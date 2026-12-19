"""Full-field event enrichment and conservative source-quality handling."""
import json
import re
from itertools import groupby

import numpy as np
import pandas as pd

ACTIONS = {"liked": ["liked", "cvm_like", "like"], "commented": ["commented", "comment"],
    "shared": ["shared", "forward", "share"], "followed": ["followed", "follow"],
    "collected": ["collected", "collect", "bookmark"], "disliked": ["disliked", "hate", "dislike"]}
JSON_FIELDS = ["category_ids", "category_paths", "root_ids", "known_fields", "quality_flags", "source_row_ids"]
TEXT_FIELDS = ["author_id", "gender", "fre_city", "fre_community_type", "fre_city_level", "raw_p_date", "raw_click"]
NUMBER_FIELDS = ["author_fans_count", "age", "mod_price", "raw_p_hour"]
EXTRA_FIELDS = [*TEXT_FIELDS, *NUMBER_FIELDS, "followed", "collected", "disliked", *JSON_FIELDS]
SCHEMA_VERSION = "event-schema-v2"


def parse_json(value, default):
    if isinstance(value, type(default)):
        return value
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
            if isinstance(parsed, type(default)):
                return parsed
        except ValueError:
            pass
        if isinstance(default, list) and value and value[0] not in "[{":
            return [item for item in value.split("|") if item]
    return default.copy()


def title_flags(value):
    text = str(value or "")
    flags = []
    if len(text) > 500:
        flags.append("oversized_title")
    if "\n" in text or "\r" in text:
        flags.append("multiline_title")
    if re.search(r"(?:^|[\r\n])\s*\d+,\d+,\d+,[^\r\n]*,(?:True|False),", text):
        flags.append("embedded_log_record")
    try:
        from .source_recovery import title_quality_flags
        flags.extend(title_quality_flags(text))
    except ImportError:
        pass
    return sorted(set(flags))


def enrich(work, frame, precise, dataset_id, row_offset=0):
    """Keep missing flags separate from false. Return unsafe-event keys."""
    for name in TEXT_FIELDS:
        work[name] = frame[name].fillna("").astype(str).str.strip() if name in frame else ""
    for name in NUMBER_FIELDS:
        values = pd.to_numeric(frame[name], errors="coerce") if name in frame else pd.Series(np.nan, index=frame.index)
        work[name] = values.where(np.isfinite(values))
    if "p_date" in frame:
        work["raw_p_date"] = frame.p_date.fillna("").astype(str)
    elif "period" in frame:
        work["raw_p_date"] = frame.period.fillna("").astype(str)
    if "p_hour" in frame:
        work["raw_p_hour"] = pd.to_numeric(frame.p_hour, errors="coerce")
    if "click" in frame:
        work["raw_click"] = frame.click.fillna("").astype(str)
    known = [parse_json(value, {}) for value in frame.known_fields] if "known_fields" in frame else [{} for _ in range(len(frame))]
    for name, aliases in ACTIONS.items():
        source = next((alias for alias in aliases if alias in frame), None)
        values = frame[source].astype("string").fillna("").str.strip().str.lower() if source else pd.Series("", index=frame.index)
        statuses = values.isin(["true", "false", "1", "0", "1.0", "0.0", "yes", "no"])
        work[name] = values.isin(["true", "1", "1.0", "yes"])
        for i, value in enumerate(statuses):
            known[i][name] = bool(value) and bool(known[i].get(name, True))
    work["known_fields"] = known
    for i, value in enumerate(work.raw_click):
        known[i]["raw_click"] = str(value).strip().lower() in {"true", "false", "1", "0", "1.0", "0.0"}
    for target, source in [("category_ids", "category_id"), ("root_ids", "root_id")]:
        work[target] = frame[target].map(lambda value: parse_json(value, [])) if target in frame else frame[source].map(lambda value: [str(value)] if pd.notna(value) else []) if source in frame else [[] for _ in range(len(frame))]
    if "category_paths" in frame:
        work["category_paths"] = frame.category_paths.map(lambda value: parse_json(value, []))
    else:
        path_fields = [name for name in ["category_id", "category_level", "parent_id", "root_id"] if name in frame]
        work["category_paths"] = [[{name: str(value) for name, value in zip(path_fields, values) if pd.notna(value)}] for values in frame[path_fields].itertuples(index=False, name=None)] if path_fields else [[] for _ in range(len(frame))]
    if "source_row_ids" in frame:
        work["source_row_ids"] = frame.source_row_ids.map(lambda value: parse_json(value, []))
    else:
        ids = frame.source_line.astype(str) if "source_line" in frame else pd.Series([str(row_offset + i + 1) for i in range(len(frame))], index=frame.index)
        work["source_row_ids"] = ids.map(lambda value: [value])
    flag_field = "quality_flags" if "quality_flags" in frame else "source_quality_flags" if "source_quality_flags" in frame else None
    flags = [parse_json(value, []) for value in frame[flag_field]] if flag_field else [[] for _ in range(len(frame))]
    unsafe = work.title.map(title_flags)
    safe_time = work.event_time.where(np.isfinite(work.event_time) & work.event_time.between(0, 4102444800))
    dates = pd.to_datetime(safe_time, unit="s", utc=True, errors="coerce").dt.tz_convert("Asia/Shanghai").dt.strftime("%Y-%m-%d") if precise and dataset_id == "shortvideo" else None
    hours = pd.to_datetime(safe_time, unit="s", utc=True, errors="coerce").dt.tz_convert("Asia/Shanghai").dt.hour if dates is not None else None
    for i in range(len(frame)):
        flags[i] = sorted(set(flags[i]) | set(unsafe.iloc[i]) | {f"unknown_{name}" for name in ACTIONS if not known[i][name]})
        flags[i].extend(f"unknown_{name}" for name in TEXT_FIELDS if str(work[name].iloc[i]).strip().lower() in {"", "unknown", "none", "null", "nan", "未知", "不详"})
        if pd.notna(work.author_fans_count.iloc[i]):
            flags[i].append("author_fans_time_unverified")
        if dates is not None and pd.notna(dates.iloc[i]) and pd.notna(work.period.iloc[i]) and dates.iloc[i] != work.period.iloc[i]:
            flags[i].append("date_epoch_mismatch")
        if dates is not None and pd.notna(work.raw_p_hour.iloc[i]):
            if pd.notna(hours.iloc[i]) and hours.iloc[i] != work.raw_p_hour.iloc[i]:
                flags[i].append("hour_epoch_mismatch")
        if not precise:
            flags[i].append("unverified_event_order")
    work["quality_flags"] = flags
    if dates is not None:
        work["period"] = dates
    bad = unsafe.map(bool)
    valid_key = work.user_id.notna() & work.video_id.notna() & np.isfinite(work.event_time)
    bad_keys = set(map(tuple, work.loc[bad & valid_key, ["user_id", "video_id", "event_time"]].itertuples(index=False, name=None)))
    return bad_keys


def merge(frame, checkpoint=None):
    """Keep first-occurrence order while holding only one event's sets at a time."""
    keys = ["user_id", "video_id", "event_time"]
    if frame.duplicated(keys).any():
        groups = frame.groupby(keys, sort=False, dropna=False).ngroup().to_numpy()
        frame = frame.iloc[np.argsort(groups, kind="stable")]
    columns = list(frame.columns)
    positions = [columns.index(key) for key in keys]
    result = {key: [] for key in columns}

    def records():
        for i, values in enumerate(frame.itertuples(index=False, name=None)):
            if checkpoint and i % 2048 == 0:
                checkpoint("merging", i, len(frame))
            yield values

    for _, group in groupby(records(), key=lambda values: tuple(values[i] for i in positions)):
        row = _merge_event(dict(zip(columns, values)) for values in group)
        for name in columns:
            result[name].append(row[name])
    if checkpoint:
        checkpoint("merging", len(frame), len(frame))
    return pd.DataFrame(result, columns=columns)


def _merge_event(records):
    conflict_fields = ["watch_time", "duration", "title", "period", *TEXT_FIELDS, *NUMBER_FIELDS]
    state = {"flags": set(), "seen": {}, "actions": {name: set() for name in ACTIONS},
             "sets": {name: set() for name in ["category_ids", "root_ids", "source_row_ids"]},
             "paths": {}, "tags": {}, "raw_click_known": False}
    for value in records:
        state.setdefault("row", value)
        state["flags"].update(value["quality_flags"])
        state["raw_click_known"] |= bool(value["known_fields"].get("raw_click"))
        for field in conflict_fields:
            current = value[field]
            if pd.notna(current):
                if field in state["seen"] and state["seen"][field] != current:
                    state["flags"].add(f"conflicting_{field}")
                state["seen"].setdefault(field, current)
        for field in ACTIONS:
            if value["known_fields"].get(field):
                state["actions"][field].add(bool(value[field]))
        for field in state["sets"]:
            state["sets"][field].update(str(item) for item in value[field] if str(item))
        for path in value["category_paths"]:
            state["paths"][json.dumps(path, sort_keys=True, ensure_ascii=False)] = path
        state["tags"].update(dict.fromkeys(tag for tag in str(value["tags"]).split("、") if tag))
    row, flags = state["row"], state["flags"]
    row["known_fields"] = {}
    row["known_fields"]["raw_click"] = state["raw_click_known"]
    for field, values in state["actions"].items():
        row["known_fields"][field] = bool(values)
        row[field] = True in values
        if len(values) > 1:
            flags.add(f"conflicting_{field}")
    for field, values in state["sets"].items():
        row[field] = sorted(values)
    row["category_paths"] = [state["paths"][key] for key in sorted(state["paths"])]
    row["tags"] = "、".join(state["tags"])
    if len(row["root_ids"]) > 1:
        flags.add("multiple_root_categories")
    row["quality_flags"] = sorted(flags)
    return row


def defaults(frame):
    result = frame.copy()
    for name in EXTRA_FIELDS:
        if name not in result:
            result[name] = [({} if name == "known_fields" else []) for _ in range(len(result))] if name in JSON_FIELDS else False if name in ACTIONS else np.nan if name in NUMBER_FIELDS else ""
    for name in JSON_FIELDS:
        result[name] = result[name].map(lambda value, field=name: parse_json(value, {} if field == "known_fields" else []))
    return fill_known_fields(result, ACTIONS)


def fill_known_fields(result, actions):
    """Legacy empty masks can only be inferred from the actions actually read."""
    missing = result.known_fields.map(lambda value: not bool(value))
    if missing.any():
        derived = [{name: str(value).strip().lower() in {"true", "false", "1", "0", "1.0", "0.0"} for name, value in zip(actions, row)} for row in result.loc[missing, list(actions)].itertuples(index=False, name=None)]
        result.loc[missing, "known_fields"] = pd.Series(derived, index=result.index[missing], dtype=object)
    return result


def feedback_conflict(flags):
    return bool(set(flags) & {f"conflicting_{field}" for field in ["watch_time", "duration", *ACTIONS]})
