"""Read-only, bounded imports. A tag-expanded row is not a new exposure."""
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd
from sqlalchemy import delete, update

from .storage import behaviors, datasets
from . import event_schema
from .import_contracts import ALIASES, RECIPE, epoch_seconds, identifiers, week_labels

PROJECT = Path(__file__).resolve().parents[3]
LOCAL_SOURCE = PROJECT / "数据集" / "Gemini_job" / "interaction_filtered.csv"


def category_source_path(original, restored, catalog):
    """Prefer the original layout. A portable fallback must match the reviewed dictionary."""
    if original.exists() or not restored.is_file():
        return original
    try:
        expected = json.loads(catalog.read_bytes())["inputs"]["categories"]["sha256"]
        if hashlib.sha256(restored.read_bytes()).hexdigest() == expected:
            return restored
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return original


CATEGORY_SOURCE = category_source_path(
    LOCAL_SOURCE.with_name("categories_cn_en.csv"),
    Path(__file__).resolve().parents[1] / "data/categories_cn_en.csv",
    Path(__file__).resolve().parents[2] / "docs/gemini-source-catalog.json",
)


def bool_column(series):
    return series.astype("string").fillna("false").str.strip().str.lower().isin(["true", "1", "1.0", "yes"])


def normalize(frame, dataset_id, category_source=CATEGORY_SOURCE, *, row_offset=0, audit=None, checkpoint=None):
    if frame.empty:
        raise ValueError("文件没有行为记录。")
    raw_rows = len(frame)
    frame = frame.reset_index(drop=True)
    work = pd.DataFrame(index=frame.index)
    present = {}
    for dest, choices in ALIASES.items():
        source = next((c for c in choices if c in frame.columns), None)
        present[dest] = source
        if source:
            work[dest] = frame[source]
    required = ["user_id", "video_id", "watch_time", "duration"]
    missing = [c for c in required if not present[c]]
    if missing:
        raise ValueError("缺少必要字段：" + ", ".join(missing) + "。VK-LSVD 请先关联 item 元数据中的视频时长，单位统一为秒。")
    for c in ["user_id", "video_id"]:
        work[c] = identifiers(frame, c, row_offset)
    for c in ["watch_time", "duration"]:
        work[c] = pd.to_numeric(work[c], errors="coerce")
    if dataset_id == "vk_lsvd":
        if not present["period"] or present["event_time"]:
            raise ValueError("VK-LSVD 兼容导入仅接受周次，请提供 week 或 period 并移除时间戳。")
        work["period"] = week_labels(work["period"], row_offset)
    if present["event_time"]:
        work["event_time"] = epoch_seconds(work["event_time"])
    else:
        # File order is valid only within one source's documented sequence.
        work["event_time"] = np.arange(row_offset, row_offset + raw_rows, dtype=float)
    if present["period"]:
        periods = work["period"].astype("string").str.replace(r"\.0$", "", regex=True)
        if dataset_id == "shortvideo":
            dates = pd.to_datetime(periods, errors="coerce", format="mixed")
            work["period"] = dates.dt.strftime("%Y-%m-%d")
        else:
            work["period"] = periods
    elif present["event_time"]:
        work["period"] = pd.to_datetime(work["event_time"], unit="s", utc=True, errors="coerce").dt.tz_convert("Asia/Shanghai").dt.strftime("%Y-%m-%d")
    else:
        raise ValueError("缺少时间字段：需要 exposed_time/timestamp 或 p_date/period/week；不能伪造时间趋势。")
    if not present["category"]:
        cat_map = {}
        if dataset_id == "shortvideo" and category_source and Path(category_source).exists():
            cats = pd.read_csv(category_source, dtype=str).drop_duplicates("category_id")
            cat_map = dict(zip(cats.category_id, cats.category_name_cn.str.strip()))
        if dataset_id == "vk_lsvd":
            work["category"] = "未分类"
        elif "root_id" in frame:
            work["category"] = frame.root_id.astype(str).map(cat_map)
        elif "category_id" in frame:
            work["category"] = frame.category_id.astype(str).map(cat_map)
        else:
            work["category"] = "未分类"
    work["category"] = work.category.fillna("未分类").astype(str).str.slice(0, 150)
    work["title"] = frame["title"].fillna("").astype(str) if "title" in frame else ""
    work["tags"] = frame["tag_name"].fillna("").astype(str) if "tag_name" in frame else frame["tags"].fillna("").astype(str) if "tags" in frame else ""
    for c in ["liked", "commented", "shared"]:
        work[c] = bool_column(work[c]) if present[c] else False
    bad_keys = event_schema.enrich(work, frame, bool(present["event_time"]), dataset_id, row_offset)
    # Bound corrupt units/extreme values before arithmetic or JSON output.
    # Ordinary replay is preserved: the watch bound is seven days, not duration.
    with np.errstate(divide="ignore", over="ignore", invalid="ignore"):
        work["watch_ratio"] = work.watch_time / work.duration
    valid = (work.user_id.notna() & work.video_id.notna() & work.user_id.ne("") & work.video_id.ne("")
        & work.user_id.str.len().le(150) & work.video_id.str.len().le(150)
        & np.isfinite(work.watch_time) & np.isfinite(work.duration)
        & work.watch_time.between(0, 604800) & work.duration.gt(0) & work.duration.le(86400)
        & np.isfinite(work.watch_ratio) & np.isfinite(work.event_time) & work.event_time.between(0, 4102444800)
        & work.period.notna() & work.period.astype("string").str.len().le(20))
    invalid_rows = int((~valid).sum())
    quarantine = work[["user_id", "video_id", "event_time"]].apply(tuple, axis=1).isin(bad_keys) if bad_keys else pd.Series(False, index=work.index)
    quarantine_rows = int((valid & quarantine).sum())
    if checkpoint:
        checkpoint("merging")
    if audit is not None:
        original = work
    work = work.loc[valid & ~quarantine].copy()
    keys = work[["user_id", "video_id", "event_time"]]
    # Boolean aggregation avoids losing a positive signal in expanded rows.
    work = event_schema.merge(work, checkpoint)
    conflicts = work.quality_flags.map(event_schema.feedback_conflict)
    conflict_keys = set(map(tuple, work.loc[conflicts, ["user_id", "video_id", "event_time"]].itertuples(index=False, name=None)))
    if conflict_keys:
        quarantine_rows += sum(key in conflict_keys for key in keys.itertuples(index=False, name=None))
    if audit is not None:
        audit(original, valid, quarantine, conflict_keys)
    bad_keys.update(conflict_keys)
    work = work.loc[~conflicts].copy()
    if not present["event_time"]:
        # The ordinal was only a local grouping key, never an observed timestamp.
        work["event_time"] = np.nan
    work["watch_ratio"] = work.watch_time / work.duration
    work["dataset_id"] = dataset_id
    quality = {"raw_rows": raw_rows, "clean_rows": len(work),
        "duplicates": raw_rows - invalid_rows - quarantine_rows - len(work), "invalid_rows": invalid_rows,
        "quarantine_rows": quarantine_rows, "quarantine_events": len(bad_keys),
        "quarantine_keys": [list(key) for key in bad_keys], "normalization_version": event_schema.SCHEMA_VERSION,
        "missing_fields": [c for c in ["liked", "commented", "shared"] if not present[c]],
        "replayed_rows": int(work.watch_ratio.gt(1).sum()),
        "sampling": "文件前 N 行；非随机样本，不代表完整数据分布",
        "validity_rules": "watch_time 0..604800 秒；duration (0,86400] 秒；派生比例有限；时间戳 1970..2100；正常重播保留",
        "deduplication": "按复合曝光键合并；保留完整分类路径、标签和冲突标记" if present["event_time"] else "缺少精确时间，保留每行；无法可靠判断同周期重复曝光",
        "row_level_flags": {flag: sum(flag in flags for flags in work.quality_flags) for flag in sorted({flag for flags in work.quality_flags for flag in flags})}}
    capabilities = {"watch_time": True, "like": bool(present["liked"]), "comment": bool(present["commented"]),
        "forward": bool(present["shared"]), "click": False, "precise_time": bool(present["event_time"]),
        "category": bool(present["category"] or (dataset_id == "shortvideo" and ("category_id" in frame or "root_id" in frame)))}
    capabilities.update({key: any(alias in frame for alias in event_schema.ACTIONS[field]) for key, field in [("follow", "followed"), ("collect", "collected"), ("dislike", "disliked")]})
    capabilities["author"] = "author_id" in frame
    if not capabilities["category"]:
        quality["missing_fields"].append("category")
    return work, quality, capabilities


def prepare_frame(frame, dataset_id, *, source_quality=None, sampling=None, audit=None, checkpoint=None):
    # Only a dedicated source reader can supply verified, structured locators.
    supplied = frame if source_quality is not None else frame.drop(columns=["source_row_ids"], errors="ignore")
    clean, quality, capabilities = normalize(supplied, dataset_id, audit=audit, checkpoint=checkpoint)
    if clean.empty and audit is None:
        raise ValueError("清洗后没有有效样本，请检查 ID、观看时长、视频时长与时间字段。")
    from . import pipeline
    digest = hashlib.sha256()
    ordered = sorted(frame.columns)
    for offset in range(0, max(1, len(frame)), 10000):
        chunk = frame.iloc[offset:offset + 10000].reindex(columns=ordered)
        text = chunk.to_csv(index=False, header=offset == 0, lineterminator="\n", float_format="%.17g")
        digest.update(text.encode("utf-8"))
        if checkpoint:
            checkpoint("fingerprint", offset + len(chunk), len(frame))
    if source_quality is None:
        quality["import_recipe"] = RECIPE
    quality["input_sha256"] = digest.hexdigest()
    quality["source_quality"] = source_quality or pipeline.source_quality("unverified_upload")
    quality["sampling_config"] = sampling or {"method": "prefix", "window_complete": False}
    return clean, quality, capabilities


def import_frame(engine, frame, dataset_id, source, *, source_quality=None, sampling=None):
    from . import pipeline
    clean, quality, capabilities = prepare_frame(frame, dataset_id, source_quality=source_quality, sampling=sampling)
    return pipeline.publish_frame(engine, clean, dataset_id, source, quality, capabilities)


def import_local(engine, limit=100000):
    if not LOCAL_SOURCE.exists():
        raise ValueError(f"未找到本地数据文件：{LOCAL_SOURCE.name}，请使用 CSV 上传。")
    frame = pd.read_csv(LOCAL_SOURCE, nrows=limit, dtype={"user_id": str, "pid": str, "root_id": str, "category_id": str})
    from .pipeline import sha256_file, source_quality
    return import_frame(engine, frame, "shortvideo", f"原始文件前 {limit:,} 行（异常标题事件已隔离，待校验）",
        source_quality=source_quality("needs_source_validation", source_sha256=sha256_file(LOCAL_SOURCE)), sampling={"method": "prefix", "requested_rows": limit, "window_complete": False})
