"""Input rules for general uploads. Official source readers own their split metadata."""
import csv
import io
import json
from collections import Counter

import pandas as pd

RECIPE = "upload-v3"
ALIASES = {
    "user_id": ["user_id", "uid"], "video_id": ["video_id", "pid", "item_id"],
    "watch_time": ["watch_time", "play_time", "timespent"], "duration": ["duration", "video_duration"],
    "liked": ["liked", "cvm_like", "like"], "commented": ["commented", "comment"],
    "shared": ["shared", "forward", "share"], "event_time": ["exposed_time", "timestamp", "event_time"],
    "period": ["p_date", "period", "date", "week"], "category": ["category", "category_name_cn"],
}


ID_TYPES = {name: str for key in ("user_id", "video_id") for name in ALIASES[key]}
ID_TYPES.update(dict.fromkeys(("author_id", "root_id", "category_id", "parent_id"), str))


def identifiers(frame, name, offset):
    keys = [key for key in ALIASES[name] if key in frame]
    result = frame[keys[0]].astype("string").str.strip().replace("", pd.NA)
    for key in keys[1:]:
        other = frame[key].astype("string").str.strip().replace("", pd.NA)
        conflicts = result.notna() & other.notna() & result.ne(other)
        if conflicts.any():
            raise ValueError(f"第 {int(conflicts.idxmax()) + offset + 2} 行 {name} 的别名列存在冲突。")
        result = result.fillna(other)
    return result


def week_labels(series, offset):
    raw = series.astype("string").str.strip()
    values = pd.to_numeric(raw.str.extract(r"^(?:week_)?([0-9]{1,2})(?:\.0)?$", expand=False), errors="coerce")
    invalid = values.isna() | ~values.between(0, 26)
    if invalid.any():
        raise ValueError(f"第 {int(invalid.idxmax()) + offset + 2} 行的周次无效，请使用 0 到 26。")
    return "week_" + values.astype(int).astype(str).str.zfill(2)


def epoch_seconds(series):
    seconds = pd.to_numeric(series, errors="coerce").astype(float)
    seconds = seconds.where(seconds < 1e11, seconds / 1000)
    missing = seconds.isna() & series.notna()
    if missing.any():
        dates = pd.to_datetime(series[missing], format="mixed", utc=True, errors="coerce")
        seconds.loc[missing] = (dates - pd.Timestamp("1970-01-01", tz="UTC")).dt.total_seconds()
    return seconds


def read_upload(stream, limit, identifiers=()):
    """Validate the header before pandas silently renames duplicate fields."""
    wrapper = io.TextIOWrapper(stream, encoding="utf-8-sig", newline="")
    try:
        header = next((row for row in csv.reader(wrapper, strict=True) if row), [])
    except csv.Error as exc:
        raise ValueError("CSV 表头引号或分隔符不完整。") from exc
    finally:
        wrapper.detach()
        stream.seek(0)
    duplicates = [name for name, count in Counter(header).items() if count > 1]
    if duplicates:
        raise ValueError("表头字段重复，请保留唯一列名：" + "、".join(duplicates))
    if identifiers is None:
        return pd.read_csv(stream, nrows=limit, dtype=str, keep_default_na=False)
    # Restrict NA inference to non-identifiers. Strings like NA and NULL are valid IDs.
    return pd.read_csv(stream, nrows=limit, converters={key: str for key in (*ID_TYPES, *identifiers) if key in header})


def validate_annotations(frame):
    """Never turn malformed feedback masks into observed negative feedback."""
    for field in ("known_fields", "category_paths"):
        if field not in frame:
            continue
        for line, value in enumerate(frame[field], 2):
            if isinstance(value, str) and not value.strip():
                continue
            if pd.api.types.is_scalar(value) and pd.isna(value):
                continue
            try:
                data = json.loads(value) if isinstance(value, str) else value
            except ValueError as exc:
                raise ValueError(f"第 {line} 行 {field} 的 JSON 格式不正确。") from exc
            if field == "known_fields":
                if not isinstance(data, dict) or not all(isinstance(v, bool) for v in data.values()):
                    raise ValueError(f"第 {line} 行 known_fields 必须是布尔值组成的对象。")
            elif not isinstance(data, list) or not all(isinstance(v, dict) for v in data):
                raise ValueError(f"第 {line} 行 category_paths 必须是分类对象数组。")
