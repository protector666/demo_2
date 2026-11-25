"""VK official byte evidence, complete cohorts and lossless snapshot boundaries."""
import copy
import hashlib
import json

import pandas as pd
import pytest
from sqlalchemy import select

pa = pytest.importorskip("pyarrow")
pq = pytest.importorskip("pyarrow.parquet")

from app import pipeline, storage, vk_ingestion as vk


def event(user=1, item=10, watch=5, **values):
    return {"user_id": user, "item_id": item, "place": 1, "platform": 2, "agent": 3,
            "timespent": watch, "like": False, "dislike": False, "share": False, "bookmark": False,
            "click_on_author": True, "open_comments": True, **values}


def write_file(root, report, name, rows, schema):
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(pa.Table.from_pylist(rows, schema=pa.schema([(key, pa.type_for_alias(value)) for key, value in schema.items()])), path,
                   row_group_size=2)
    parquet = pq.ParquetFile(path)
    entry = {"path": name, "bytes": path.stat().st_size, "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
             "schema": schema, "rows": parquet.metadata.num_rows, "row_groups": parquet.metadata.num_row_groups}
    report["files"] = [item for item in report["files"] if item["path"] != name] + [entry]
    report["official"]["files"][name] = {key: entry[key] for key in ("bytes", "sha256")}


def finish_report(report):
    by_name = {item["path"]: item for item in report["files"]}
    report["files"] = [by_name[name] for name in vk.expected_files()]
    report["source_content_fingerprint"] = hashlib.sha256(json.dumps(
        [{key: item[key] for key in ("path", "bytes", "sha256")} for item in report["files"]],
        sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    return report


@pytest.fixture
def source(tmp_path):
    root = tmp_path / "source"
    report = {"schema": "pulselens-vk-source-verification-v1", "status": "passed", "official_bytes_verified": True,
        "repository": vk.REPOSITORY, "subset": vk.SUBSET, "checked_at": "2026-11-15T00:00:00+00:00", "files": [],
        "official": {"repository": vk.REPOSITORY, "revision": vk.REVISION, "files": {}}}
    for name in vk.expected_files()[:27]:
        rows = ([event(), event(watch=255, like=True), event(user=2, item=11, watch=2, like=None)] if "week_00" in name
                else [event(user=2, watch=0)] if "week_01" in name
                else [event(item=11, watch=20), event(user=99, item=12)] if "week_25" in name
                else [event(user=2, item=12, watch=6), event(user=99)] if "week_26" in name else [])
        write_file(root, report, name, rows, vk.INTERACTION_SCHEMA)
    write_file(root, report, "metadata/items_metadata.parquet", [
        {"item_id": item, "author_id": item + 100, "duration": duration, "train_interactions_rank": item}
        for item, duration in [(10, 10), (11, 20), (12, 5)]], vk.ITEM_SCHEMA)
    write_file(root, report, "metadata/users_metadata.parquet", [
        {"user_id": user, "age": 20, "gender": 0, "geo": 7, "train_interactions_rank": user}
        for user in (1, 2, 99)], vk.USER_SCHEMA)
    return root, finish_report(report)


def prepare(source, **options):
    root, report = source
    return vk.prepare_cohort(root, verification_report=report, **options)


def test_native_feedback_provenance_and_no_fake_epoch(source):
    frame, quality, caps, identity = prepare(source)
    assert len(frame) == 6
    assert set(frame.user_id) == {"1", "2"}  # Validation-only user 99 is ineligible.
    assert quality["sampling_config"]["split_counts"] == {"train": 4, "validation": 1, "test": 1}
    assert frame.event_time.isna().all() and caps["precise_time"] is False
    assert set(frame.period) == {"week_00", "week_01", "week_25", "week_26"}
    first, repeat, unknown = frame.iloc[0], frame.iloc[1], frame.iloc[2]
    assert first.liked == False and first.known_fields["liked"] is True
    assert unknown.liked == False and unknown.known_fields["liked"] is False
    assert first.commented == False and first.known_fields["commented"] is False
    assert first.followed == False and first.known_fields["raw_click"] is False
    assert first.source_row_ids[0] == {"dataset": "vk_lsvd", "split": "train", "week": 0,
        "file": f"{vk.PREFIX}/train/week_00.parquet", "row": 0, "context": {
            "open_comments": True, "click_on_author": True, "place": 1, "platform": 2, "agent": 3,
            "user_gender": 0, "user_geo": 7, "user_train_interactions_rank": 1, "item_train_interactions_rank": 10}}
    assert repeat.source_row_ids[0]["row"] == 1
    assert repeat.watch_time == 255 and repeat.watch_ratio == 25.5
    assert "timespent_uint8_boundary_255" in repeat.quality_flags
    assert quality["preserved_repeat_user_item_week_rows"] == 1 and quality["duplicates"] == 0
    assert caps["category"] is False and caps["click"] is False and caps["comment"] is False
    assert caps["forward"] and caps["author_click"] and caps["official_splits"]
    assert identity["source_content_fingerprint"] == source[1]["source_content_fingerprint"]
    assert quality["provenance"]["source_sha256"] == identity["source_content_fingerprint"]
    assert quality["source_quality"]["status"] == "official_files_verified"
    assert quality["source_quality"]["upstream_verified"] is False
    assert quality["ordering_protocol"]["status"] == "frozen_not_evaluated"


def test_hash_cohort_reads_all_selected_user_records_independent_of_chunks(source):
    small, quality, _, _ = prepare(source, cohort_users=1, seed=42, batch_size=1)
    large, other, _, _ = prepare(source, cohort_users=1, seed=42, batch_size=1000)
    selected = min([1, 2], key=lambda user: (hashlib.sha256(f"42:{user}".encode()).digest(), user))
    assert set(small.user_id) == {str(selected)}
    assert len(small) == 3
    assert small.source_row_ids.map(lambda rows: rows[0]["split"]).isin(["validation", "test"]).sum() == 1
    pd.testing.assert_frame_equal(small, large)
    assert quality == other


def test_budget_rejects_complete_count_before_any_publish(source, monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("Over-budget import must never call the snapshot/activation publisher")
    monkeypatch.setattr(pipeline, "publish_frame", forbidden)
    with pytest.raises(vk.CohortValidationError, match="6.*5") as failure:
        vk.import_vk(None, source_root=source[0], verification_report=source[1], max_events=5, batch_size=1)
    assert failure.value.diagnostics["selected_rows"] == 6


@pytest.mark.parametrize("problem", ["zero", "missing", "null_duration", "null_watch"])
def test_invalid_ratio_rows_reject_whole_window_with_exact_source_evidence(source, problem):
    root, report = source
    if problem == "null_watch":
        name = f"{vk.PREFIX}/train/week_00.parquet"
        rows = pq.read_table(root / name).to_pylist()
        rows[0]["timespent"] = None
        write_file(root, report, name, rows, vk.INTERACTION_SCHEMA)
    else:
        name = "metadata/items_metadata.parquet"
        rows = pq.read_table(root / name).to_pylist()
        rows = [row for row in rows if row["item_id"] != 10] if problem == "missing" else rows
        if problem != "missing":
            rows[0]["duration"] = 0 if problem == "zero" else None
        write_file(root, report, name, rows, vk.ITEM_SCHEMA)
    finish_report(report)
    with pytest.raises(vk.CohortValidationError) as failure:
        prepare(source)
    diagnostics = failure.value.diagnostics
    assert diagnostics["selected_rows"] == 6 and diagnostics["rejected_rows"] >= 1
    assert diagnostics["rows"][0]["row"] == 0
    assert diagnostics["rows"][0]["file"].endswith("train/week_00.parquet")


def test_missing_user_metadata_is_retained_and_flagged(source):
    root, report = source
    name = "metadata/users_metadata.parquet"
    rows = [row for row in pq.read_table(root / name).to_pylist() if row["user_id"] != 1]
    write_file(root, report, name, rows, vk.USER_SCHEMA)
    finish_report(report)
    frame, quality, _, _ = prepare(source)
    assert len(frame) == 6 and quality["metadata_join"]["missing_user_rows"] == 3
    assert all("missing_user_metadata" in flags for flags in frame.loc[frame.user_id.eq("1"), "quality_flags"])
    assert frame.loc[frame.user_id.eq("1"), "age"].isna().all()


def test_duplicate_metadata_primary_key_is_not_arbitrarily_joined(source):
    root, report = source
    name = "metadata/items_metadata.parquet"
    rows = pq.read_table(root / name).to_pylist()
    write_file(root, report, name, [*rows, rows[0]], vk.ITEM_SCHEMA)
    finish_report(report)
    with pytest.raises(vk.CohortValidationError, match="主键重复"):
        prepare(source)


def test_source_sha_and_official_revision_are_checked_before_sampling(source):
    root, report = source
    bad = copy.deepcopy(report)
    bad["official"]["revision"] = "0" * 40
    with pytest.raises(ValueError, match="revision"):
        vk.prepare_cohort(root, verification_report=bad)
    path = root / vk.expected_files()[0]
    with path.open("ab") as stream:
        stream.write(b"modified")
    with pytest.raises(ValueError, match="SHA256"):
        prepare(source)


def test_report_fingerprint_cannot_disagree_with_its_29_files(source):
    root, report = source
    report["source_content_fingerprint"] = "0" * 64
    with pytest.raises(ValueError, match="聚合指纹"):
        vk.verify_source(root, verification_report=report)


def test_source_changes_during_decoding_are_rechecked_before_publish(source, monkeypatch):
    original = vk._metadata

    def changing_metadata(root, kind, wanted, batch_size):
        result = original(root, kind, wanted, batch_size)
        if kind == "users":
            with (root / vk.expected_files()[0]).open("ab") as stream:
                stream.write(b"changed-during-import")
        return result

    monkeypatch.setattr(vk, "_metadata", changing_metadata)
    monkeypatch.setattr(pipeline, "publish_frame", lambda *args, **kwargs: pytest.fail("Changed source must not publish"))
    with pytest.raises(ValueError, match="SHA256"):
        vk.import_vk(None, source[0], verification_report=source[1])


def test_duration_uint8_boundary_is_preserved_without_claiming_censoring(source):
    root, report = source
    name = "metadata/items_metadata.parquet"
    rows = pq.read_table(root / name).to_pylist()
    rows[0]["duration"] = 255
    write_file(root, report, name, rows, vk.ITEM_SCHEMA)
    finish_report(report)
    frame, quality, _, _ = prepare(source)
    item = frame.loc[frame.video_id.eq("10")]
    assert item.duration.eq(255).all()
    assert all("duration_uint8_boundary_255" in flags for flags in item.quality_flags)
    assert quality["row_level_flags"]["duration_uint8_boundary_255"] == 3


@pytest.mark.parametrize("problem", ["local_only", "missing_file", "official_sha", "duplicate_file"])
def test_partial_or_nonofficial_verification_evidence_is_rejected(source, problem):
    root, report = source
    if problem == "local_only":
        report["official_bytes_verified"] = False
    elif problem == "missing_file":
        report["files"].pop()
    elif problem == "official_sha":
        report["official"]["files"][vk.expected_files()[0]]["sha256"] = "0" * 64
    else:
        report["files"][-1] = report["files"][0]
    with pytest.raises(ValueError):
        vk.prepare_cohort(root, verification_report=report)


def test_source_status_is_lightweight_and_resolves_second_complete_location(source, tmp_path, monkeypatch):
    root, report = source
    monkeypatch.setattr(vk, "_sha256", lambda path: pytest.fail("GET status must not hash source files"))
    status = vk.source_status(root, verification_report=report)
    assert status["available"] and status["present_files"] == 29
    assert status["verification"]["status"] == "passed"
    alternate = tmp_path / "project/数据集/VK-LSVD"
    alternate.parent.mkdir(parents=True)
    root.rename(alternate)
    monkeypatch.setattr(vk, "PROJECT", tmp_path / "project")
    assert vk.default_source_root() == alternate
    (alternate / vk.expected_files()[0]).unlink()
    assert vk.source_status(alternate, verification_report=report)["available"] is False


def test_snapshot_roundtrip_preserves_context_and_other_dataset(client, source):
    engine = client.app.state.engine
    shortvideo_before = storage.get_dataset(engine, "shortvideo")
    original_shortvideo = pipeline.csv_frame(storage.read_behaviors(engine, "shortvideo"))
    with engine.connect() as connection:
        experiments_before = connection.execute(select(storage.experiments)).all()
        studies_before = connection.execute(select(storage.studies)).all()
    result = vk.import_vk(engine, source_root=source[0], verification_report=source[1], batch_size=1)
    assert result["status"] == "completed" and result["raw_rows"] == 6
    version = result["version"]
    frame = storage.read_behaviors(engine, "vk_lsvd")
    assert frame.event_time.isna().all()
    assert frame.source_row_ids.map(lambda rows: isinstance(rows[0], dict)).all()
    assert frame.source_row_ids.map(lambda rows: rows[0]["context"]["open_comments"]).all()
    metadata = storage.get_dataset(engine, "vk_lsvd")
    assert metadata["time_granularity"] == "week" and metadata["capabilities"]["category"] is False
    folder = pipeline.snapshot_directory("vk_lsvd", version)
    csv_before = (folder / "data.csv").read_bytes()
    manifest_before = (folder / "manifest.json").read_bytes()
    repeated = vk.import_vk(engine, source[0], verification_report=source[1], batch_size=1000)
    assert repeated["version"] == version
    assert (folder / "data.csv").read_bytes() == csv_before
    assert (folder / "manifest.json").read_bytes() == manifest_before
    pipeline.restore_version(engine, "vk_lsvd", version)
    restored = storage.read_behaviors(engine, "vk_lsvd")
    assert restored.source_row_ids.tolist() == frame.source_row_ids.tolist()
    assert storage.get_dataset(engine, "shortvideo") == shortvideo_before
    pd.testing.assert_frame_equal(original_shortvideo, pipeline.csv_frame(storage.read_behaviors(engine, "shortvideo")))
    with engine.connect() as connection:
        assert connection.execute(select(storage.experiments)).all() == experiments_before
        assert connection.execute(select(storage.studies)).all() == studies_before


@pytest.mark.parametrize("options", [{"cohort_users": True}, {"seed": -1}, {"max_events": 200001}, {"batch_size": 0}])
def test_invalid_bounds_are_rejected_without_source_io(options, monkeypatch):
    monkeypatch.setattr(vk, "verify_source", lambda *args, **kwargs: pytest.fail("No source IO for invalid options"))
    with pytest.raises(ValueError, match="超出范围"):
        vk.prepare_cohort(**options)
