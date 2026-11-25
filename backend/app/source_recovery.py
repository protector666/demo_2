"""Conservative, reproducible physical-record recovery for the supplied Gemini CSV.

This recipe reconstructs a local artifact; it never certifies upstream ground truth.
"""
from __future__ import annotations

import base64
import csv
import hashlib
import json
import math
import os
import re
import sqlite3
import uuid
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable
from zoneinfo import ZoneInfo

RECIPE = "recover-physical-log-v1"
SOURCE_STATUS = "reconstructed_pending_validation"
FIELDS = ["user_id", "pid", "author_id", "category_id", "category_level", "parent_id", "root_id",
          "exposed_time", "author_fans_count", "watch_time", "duration", "cvm_like", "click", "comment",
          "follow", "collect", "forward", "hate", "tag_name", "title", "p_hour", "p_date", "gender", "age",
          "mod_price", "fre_city", "fre_community_type", "fre_city_level"]
PROVENANCE_FIELDS = ["source_line", "source_byte_offset", "source_byte_length", "source_raw_sha256",
                     "recovery_method", "source_status", "source_quality_flags"]
LOG_PREFIX = re.compile(r"(?m)^\s*\d+,\d+,\d+,\d+,[123],\d+,\d+,\d{10},")
CN_TIMEZONE = ZoneInfo("Asia/Shanghai")


class RecoveryError(ValueError):
    """A machine-readable reason that does not disclose source record contents."""


def title_quality_flags(value: str) -> list[str]:
    flags = []
    if len(value) > 500:
        flags.append("title_over_500_chars")
    if "\n" in value or "\r" in value:
        flags.append("title_has_linebreak")
    if LOG_PREFIX.search(value):
        flags.append("title_contains_embedded_log")
    return flags


def detect_contaminated_title(value: str) -> bool:
    return bool(title_quality_flags(str(value)))


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(4 * 1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _one_field(text: str) -> str:
    try:
        row = next(csv.reader([text], strict=True))
    except csv.Error as error:
        raise RecoveryError("ambiguous_non_title_quote") from error
    if len(row) != 1:
        raise RecoveryError("ambiguous_non_title_field")
    return row[0]


def validate_fields(row: list[str]) -> list[str]:
    if len(row) != 28:
        raise RecoveryError("wrong_field_count")
    # Stable prefix and suffix are validated independently of the text fields.
    for position in [0, 1, 2, 3, 4, 5, 6, 8, 20, 21]:
        if not re.fullmatch(r"\d+", row[position]):
            raise RecoveryError("invalid_integer_structure")
    if row[4] not in {"1", "2", "3"}:
        raise RecoveryError("invalid_category_level")
    if not re.fullmatch(r"\d{8}", row[21]):
        raise RecoveryError("invalid_date_structure")
    if not re.fullmatch(r"\d{10}", row[7]):
        raise RecoveryError("invalid_epoch_structure")
    try:
        watch, duration = float(row[9]), float(row[10])
        age, price = float(row[23]), float(row[24])
        if not all(math.isfinite(value) for value in [watch, duration, age, price]):
            raise RecoveryError("nonfinite_numeric")
        if watch < 0 or duration <= 0 or age < 0 or price < 0 or not math.isfinite(watch / duration):
            raise RecoveryError("invalid_numeric_range")
        stamp = datetime.fromtimestamp(int(row[7]), CN_TIMEZONE)
        parsed_date = datetime.strptime(row[21], "%Y%m%d").date()
        if not 0 <= int(row[20]) <= 23:
            raise RecoveryError("invalid_hour")
    except (ValueError, OverflowError) as error:
        if isinstance(error, RecoveryError):
            raise
        raise RecoveryError("invalid_numeric_or_calendar_value") from error
    for value in row[11:18]:
        if value.lower() not in {"true", "false"}:
            raise RecoveryError("invalid_boolean_literal")
    flags = []
    # Recorded date/hour may describe a different logging stage. Preserve these
    # values and report disagreement; do not invent a semantics or delete them.
    if parsed_date != stamp.date():
        flags.append("date_epoch_mismatch")
    if int(row[20]) != stamp.hour:
        flags.append("hour_epoch_mismatch")
    if row[22] not in {"M", "F", "unknown"}:
        raise RecoveryError("invalid_gender_literal")
    if any(not value.strip() for value in row[18:20] + row[25:28]):
        raise RecoveryError("missing_text_field")
    if "\x00" in "".join(row):
        raise RecoveryError("nul_character")
    return flags


def inspect_physical_line(raw: bytes) -> tuple[list[str] | None, str, list[str]]:
    """Return a validated row or a quarantine reason; do not guess text delimiters."""
    try:
        text = raw.decode("utf-8").removesuffix("\n").removesuffix("\r")
    except UnicodeError:
        return None, "invalid_utf8", []
    if not text:
        return None, "blank_physical_line", []
    try:
        parsed = next(csv.reader([text], strict=True))
    except csv.Error:
        parsed = None
    if parsed is not None and len(parsed) == 28:
        try:
            temporal_flags = validate_fields(parsed)
        except RecoveryError as error:
            return None, str(error), []
        flags = title_quality_flags(parsed[19])
        if "title_contains_embedded_log" in flags or "title_has_linebreak" in flags:
            return None, "embedded_record_or_linebreak", flags
        return parsed, "strict_csv_physical", [*temporal_flags, *flags]
    # A malformed title quote can absorb subsequent log records in a normal CSV
    # reader. Recovery is allowed only with exactly 27 literal commas: the 18
    # prefix fields, tag, literal title and 8 suffix fields have unique boundaries.
    # Extra delimiters are ambiguous and remain quarantined.
    literal = text.split(",")
    if len(literal) != 28:
        return None, "ambiguous_delimiters_or_quoted_multiline", []
    if '"' not in literal[19]:
        return None, "unexplained_csv_structure", []
    try:
        fixed = [_one_field(value) for value in literal[:19]] + [literal[19]] + [_one_field(value) for value in literal[20:]]
        temporal_flags = validate_fields(fixed)
    except RecoveryError as error:
        return None, str(error), []
    title_flags = title_quality_flags(fixed[19])
    if "title_contains_embedded_log" in title_flags or "title_has_linebreak" in title_flags:
        return None, "embedded_record_or_linebreak", title_flags
    return fixed, "anchored_literal_title_quote", ["literal_title_quote_preserved", *temporal_flags, *title_flags]


def _header(raw: bytes) -> None:
    try:
        row = next(csv.reader([raw.decode("utf-8-sig").rstrip("\r\n")], strict=True))
    except (UnicodeError, csv.Error) as error:
        raise RecoveryError("invalid_header") from error
    if row != FIELDS:
        raise RecoveryError("unsupported_source_schema")


def scan_physical_source(source_path: Path | str, max_lines: int = 100000) -> dict:
    if max_lines < 1:
        raise RecoveryError("max_lines_must_be_positive")
    methods, quarantine = Counter(), Counter()
    rows, bytes_read = 0, 0
    with Path(source_path).open("rb") as stream:
        raw = stream.readline()
        _header(raw)
        bytes_read = len(raw)
        for raw in stream:
            rows += 1
            bytes_read += len(raw)
            row, method, _ = inspect_physical_line(raw)
            (methods if row is not None else quarantine)[method] += 1
            if rows >= max_lines:
                break
    return {"recipe": RECIPE, "sampled_physical_data_lines": rows, "sampled_bytes": bytes_read,
            "methods": dict(methods), "quarantine_reasons": dict(quarantine), "upstream_truth_verified": False}


def recover_source(source_path: Path | str, output_dir: Path | str, *, recipe: str = RECIPE,
                   progress: Callable[[dict], None] | None = None, overwrite: bool = False) -> dict:
    if recipe != RECIPE:
        raise RecoveryError("unsupported_recipe")
    source, output = Path(source_path).resolve(), Path(output_dir).resolve()
    if source.is_relative_to(output):
        raise RecoveryError("source_must_be_outside_output_directory")
    output.mkdir(parents=True, exist_ok=True)
    manifest_path = output / "manifest.json"
    if manifest_path.exists() and not overwrite:
        raise RecoveryError("recovery_manifest_already_exists")
    original_stat = source.stat()
    original_hash = sha256_file(source)
    nonce = uuid.uuid4().hex[:12]
    recovered_temp = output / f"recovered-{nonce}.csv.tmp"
    quarantine_temp = output / f"quarantine-{nonce}.jsonl.tmp"
    keys_path = output / f"keys-{nonce}.sqlite.tmp"
    methods, quarantine, flag_counts = Counter(), Counter(), Counter()
    line_count = retained = quarantined = byte_offset = 0
    min_epoch = max_epoch = None
    duplicate_feedback_conflicts = 0
    digest = hashlib.sha256()
    keys = sqlite3.connect(keys_path)
    keys.execute("PRAGMA journal_mode=OFF")
    keys.execute("PRAGMA synchronous=OFF")
    keys.execute("CREATE TABLE event_keys(uid TEXT,item TEXT,stamp TEXT,feedback TEXT,conflict INTEGER,PRIMARY KEY(uid,item,stamp)) WITHOUT ROWID")
    insert_keys = """INSERT INTO event_keys VALUES (?,?,?,?,?) ON CONFLICT(uid,item,stamp)
        DO UPDATE SET conflict=CASE WHEN event_keys.feedback<>excluded.feedback THEN 1 ELSE event_keys.conflict END"""
    pending_keys = []
    try:
        with source.open("rb") as source_stream, recovered_temp.open("w", encoding="utf-8", newline="") as recovered_stream, quarantine_temp.open("w", encoding="utf-8") as quarantine_stream:
            writer = csv.writer(recovered_stream, lineterminator="\n")
            writer.writerow(FIELDS + PROVENANCE_FIELDS)
            header_raw = source_stream.readline()
            _header(header_raw)
            digest.update(header_raw)
            byte_offset = len(header_raw)
            for source_line, raw in enumerate(source_stream, start=2):
                line_count += 1
                digest.update(raw)
                raw_hash = hashlib.sha256(raw).hexdigest()
                row, method, flags = inspect_physical_line(raw)
                if row is None:
                    quarantined += 1
                    quarantine[method] += 1
                    quarantine_stream.write(json.dumps({"source_line": source_line, "source_byte_offset": byte_offset,
                        "source_byte_length": len(raw), "source_raw_sha256": raw_hash,
                        "reason": method, "flags": flags, "raw_base64": base64.b64encode(raw).decode("ascii")}, ensure_ascii=False) + "\n")
                else:
                    retained += 1
                    methods[method] += 1
                    flag_counts.update(flags)
                    writer.writerow(row + [source_line, byte_offset, len(raw), raw_hash, method, SOURCE_STATUS, "|".join(flags)])
                    stamp = int(row[7])
                    min_epoch = stamp if min_epoch is None else min(min_epoch, stamp)
                    max_epoch = stamp if max_epoch is None else max(max_epoch, stamp)
                    # Differing same-key records remain in recovered.csv. The
                    # manifest reports their conflict; no field is silently merged.
                    pending_keys.append((row[0], row[1], row[7], json.dumps(row[9:18], separators=(",", ":")), 0))
                    if len(pending_keys) >= 10000:
                        keys.executemany(insert_keys, pending_keys)
                        pending_keys.clear()
                byte_offset += len(raw)
                if line_count % 100000 == 0 and progress:
                    progress({"physical_data_lines": line_count, "retained_rows": retained,
                              "quarantined_rows": quarantined, "bytes_read": byte_offset})
            if pending_keys:
                keys.executemany(insert_keys, pending_keys)
            keys.commit()
        final_stat = source.stat()
        if digest.hexdigest() != original_hash or final_stat.st_size != original_stat.st_size or final_stat.st_mtime_ns != original_stat.st_mtime_ns:
            raise RecoveryError("source_changed_during_recovery")
        unique_events, users, items = keys.execute("SELECT count(*),count(distinct uid),count(distinct item) FROM event_keys").fetchone()
        duplicate_feedback_conflicts = keys.execute("SELECT count(*) FROM event_keys WHERE conflict=1").fetchone()[0]
        recovered_hash, quarantine_hash = sha256_file(recovered_temp), sha256_file(quarantine_temp)
        manifest = {"schema_version": 1, "status": "completed", "recipe": RECIPE,
            "source_status": SOURCE_STATUS, "upstream_truth_verified": False,
            "created_at": datetime.now(timezone.utc).isoformat(), "source_sha256": original_hash,
            "recovered_sha256": recovered_hash, "row_count": retained, "unique_events": unique_events,
            "users": users, "items": items, "source_unmodified": True,
            "source": {"path": str(source), "bytes": original_stat.st_size, "sha256": original_hash, "mtime_ns": original_stat.st_mtime_ns},
            "outputs": {"recovered_csv": "recovered.csv", "quarantine_jsonl": "quarantine.jsonl",
                        "recovered_sha256": recovered_hash, "quarantine_sha256": quarantine_hash},
            "counts": {"physical_data_lines": line_count, "retained_rows": retained, "quarantined_rows": quarantined,
                       "methods": dict(methods), "quarantine_reasons": dict(quarantine), "quality_flags": dict(flag_counts),
                       "same_key_feedback_conflicts": duplicate_feedback_conflicts},
            "time_window": {"min_epoch": min_epoch, "max_epoch": max_epoch,
                            "min_date": datetime.fromtimestamp(min_epoch, CN_TIMEZONE).date().isoformat() if min_epoch is not None else None,
                            "max_date": datetime.fromtimestamp(max_epoch, CN_TIMEZONE).date().isoformat() if max_epoch is not None else None},
            "warnings": ["重建结果仍待官方源文件与生成流程核验，不能宣称已恢复上游真实日志。",
                         "仅保留经过固定前后字段验证的物理行；含分隔歧义或非法字段的行已隔离。",
                         "p_date/p_hour与曝光时间不一致仅标记并保留，字段业务语义待确认；分析日期应显式从曝光epoch派生。",
                         "恢复时保留无法证明为CSV包裹符的标题引号字面值，不按猜测删改标题。",
                         "同一复合键的不同反馈原样保留并计数；下游须执行明确的冲突隔离规则。"],
            "validation": {"header_exact_28_fields": True, "numeric_boolean_calendar_validation": True,
                           "date_hour_consistency_required": False,
                           "date_hour_disagreement": "preserved_and_flagged_not_assumed_invalid", "no_invented_values": True,
                           "original_sha256_unchanged": True},
        }
        os.replace(recovered_temp, output / "recovered.csv")
        os.replace(quarantine_temp, output / "quarantine.jsonl")
        manifest_temp = output / f"manifest-{nonce}.json.tmp"
        manifest_temp.write_text(json.dumps(manifest, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
        os.replace(manifest_temp, manifest_path)
        return manifest
    finally:
        keys.close()
        # Delete only this function's explicitly named derived scratch file.
        if keys_path.parent.resolve() == output and keys_path.exists():
            keys_path.unlink()
