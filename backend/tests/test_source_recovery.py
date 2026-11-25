import csv
import hashlib
import io
import json

import pytest

from app.source_recovery import (FIELDS, RECIPE, RecoveryError, detect_contaminated_title,
                                 inspect_physical_line, recover_source, scan_physical_source)


def record(**changes):
    values = {"user_id": "1", "pid": "20", "author_id": "30", "category_id": "40",
              "category_level": "1", "parent_id": "40", "root_id": "40", "exposed_time": "1663333100",
              "author_fans_count": "100", "watch_time": "8", "duration": "12", "cvm_like": "False",
              "click": "True", "comment": "False", "follow": "False", "collect": "False", "forward": "False",
              "hate": "False", "tag_name": "生活", "title": "正常标题", "p_hour": "20", "p_date": "20220916",
              "gender": "M", "age": "30", "mod_price": "2000", "fre_city": "上海",
              "fre_community_type": "unknown", "fre_city_level": "一线城市"}
    values.update(changes)
    return [values[name] for name in FIELDS]


def encode(row):
    stream = io.StringIO(newline="")
    csv.writer(stream, lineterminator="\n").writerow(row)
    return stream.getvalue().encode("utf-8")


def test_strict_quoted_commas_roundtrip_without_changing_text():
    original = record(tag_name="生活,记录", title='他说"你好",今天', fre_city="上海,市区")
    row, method, flags = inspect_physical_line(encode(original))
    assert row == original
    assert method == "strict_csv_physical"
    assert flags == []
    assert next(csv.reader([encode(row).decode().rstrip("\n")], strict=True)) == original


def test_unbalanced_title_quote_is_preserved_as_literal_in_unique_layout():
    original = record(title='"没有闭合的标题')
    raw = (",".join(original) + "\n").encode()
    row, method, flags = inspect_physical_line(raw)
    assert row == original
    assert method == "anchored_literal_title_quote"
    assert "literal_title_quote_preserved" in flags
    assert next(csv.reader([encode(row).decode().rstrip("\n")], strict=True))[19] == original[19]


def test_extra_delimiters_in_broken_title_are_quarantined_instead_of_guessed():
    raw = (",".join(record(title='"含有,无法证明边界的标题')) + "\n").encode()
    row, reason, _ = inspect_physical_line(raw)
    assert row is None
    assert reason == "ambiguous_delimiters_or_quoted_multiline"


def test_fallback_never_accepts_residual_carriage_return():
    raw = (",".join(record(title='"标题\r残余换行')) + "\n").encode()
    row, reason, _ = inspect_physical_line(raw)
    assert row is None
    assert reason == "embedded_record_or_linebreak"


def test_broken_tag_is_never_repaired_as_a_title_problem():
    raw = (",".join(record(tag_name='"不闭合标签', title='"标题引号')) + "\n").encode()
    row, _, _ = inspect_physical_line(raw)
    assert row is None


@pytest.mark.parametrize("changes,reason", [
    ({"watch_time": "-1"}, "invalid_numeric_range"),
    ({"duration": "0"}, "invalid_numeric_range"),
    ({"cvm_like": "perhaps"}, "invalid_boolean_literal"),
    ({"p_hour": "24"}, "invalid_hour"),
    ({"p_date": "20220231"}, "invalid_numeric_or_calendar_value"),
    ({"p_date": "2022096"}, "invalid_date_structure"),
])
def test_invalid_feedback_and_temporal_structure_are_quarantined(changes, reason):
    row, actual, _ = inspect_physical_line(encode(record(**changes)))
    assert row is None
    assert actual == reason


def test_valid_recorded_hour_and_date_are_preserved_with_disagreement_flags():
    original = record(p_hour="21", p_date="20220917")
    row, method, flags = inspect_physical_line(encode(original))
    assert row == original
    assert method == "strict_csv_physical"
    assert "date_epoch_mismatch" in flags and "hour_epoch_mismatch" in flags


def test_recovery_is_separate_atomic_and_preserves_provenance_and_conflicts(tmp_path):
    source = tmp_path / "source.csv"
    first = encode(record())
    conflict = encode(record(watch_time="9"))
    broken = (",".join(record(pid="21", title='"保留字面引号')) + "\n").encode()
    ambiguous = (",".join(record(pid="22", title='"含逗号,不猜测')) + "\n").encode()
    header = encode(FIELDS)
    original = header + first + conflict + broken + ambiguous
    source.write_bytes(original)
    before = hashlib.sha256(original).hexdigest()
    out = tmp_path / "derived"
    manifest = recover_source(source, out)
    assert source.read_bytes() == original
    assert manifest["source_sha256"] == before
    assert manifest["source_unmodified"] is True
    assert manifest["source_status"] == "reconstructed_pending_validation"
    assert manifest["upstream_truth_verified"] is False
    assert manifest["row_count"] == 3
    assert manifest["unique_events"] == 2
    assert manifest["counts"]["same_key_feedback_conflicts"] == 1
    assert manifest["counts"]["quarantined_rows"] == 1
    assert manifest["recovered_sha256"] == hashlib.sha256((out / "recovered.csv").read_bytes()).hexdigest()
    with (out / "recovered.csv").open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert rows[0]["watch_time"] == "8" and rows[1]["watch_time"] == "9"
    assert rows[2]["title"].startswith('"')
    offset = int(rows[0]["source_byte_offset"])
    length = int(rows[0]["source_byte_length"])
    assert original[offset:offset + length] == first
    assert rows[0]["source_raw_sha256"] == hashlib.sha256(first).hexdigest()
    quarantine = json.loads((out / "quarantine.jsonl").read_text(encoding="utf-8"))
    assert quarantine["reason"] == "ambiguous_delimiters_or_quoted_multiline"
    with pytest.raises(RecoveryError, match="already_exists"):
        recover_source(source, out)


def test_legitimate_multiline_text_is_quarantined_without_reconstructing_it(tmp_path):
    source = tmp_path / "source.csv"
    source.write_bytes(encode(FIELDS) + encode(record(title="合法的\n多行标题")))
    manifest = recover_source(source, tmp_path / "out")
    assert manifest["row_count"] == 0
    assert manifest["counts"]["quarantined_rows"] == 2


def test_recipe_and_header_are_explicit_and_no_source_directory_output(tmp_path):
    source = tmp_path / "source.csv"
    source.write_bytes(encode(FIELDS) + encode(record()))
    with pytest.raises(RecoveryError, match="unsupported_recipe"):
        recover_source(source, tmp_path / "out", recipe="guess")
    with pytest.raises(RecoveryError, match="outside_output"):
        recover_source(source, tmp_path)
    source.write_bytes(b"user_id,pid\n1,2\n")
    with pytest.raises(RecoveryError, match="unsupported_source_schema"):
        scan_physical_source(source)


def test_scan_is_bounded_and_title_detector_exposes_conservative_flags(tmp_path):
    source = tmp_path / "source.csv"
    source.write_bytes(encode(FIELDS) + encode(record()) * 3)
    result = scan_physical_source(source, max_lines=2)
    assert result["sampled_physical_data_lines"] == 2
    assert result["methods"] == {"strict_csv_physical": 2}
    assert result["recipe"] == RECIPE
    assert detect_contaminated_title("a" * 501)
    assert detect_contaminated_title("title\n1,2,3,4,1,4,4,1663333100,rest")
    assert not detect_contaminated_title("普通标题")
