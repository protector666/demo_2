"""Inspect raw columns, validate a mapping and trace exclusions to input records."""
import csv
import io
import json
from collections import Counter

import pandas as pd

from . import ingestion
from .import_contracts import ALIASES, validate_annotations
from .report_writer import safe_cell
from .upload_files import read_table

REQUIRED = ("user_id", "video_id", "watch_time", "duration")
FIELDS = {**ALIASES, "title": ["title"], "tags": ["tag_name", "tags"],
          "followed": ["followed", "follow"], "collected": ["collected", "collect", "bookmark"],
          "disliked": ["disliked", "hate", "dislike"]}


def inspect(stream, filename):
    with stream:
        frame = read_table(stream, filename, 5, None)
    if frame.empty:
        raise ValueError("文件没有行为记录。")
    names = list(frame.columns)
    return {"columns": names, "rows": [[str(v)[:100] for v in row] for row in frame.itertuples(index=False, name=None)],
            "suggested": {key: next((col for col in aliases if col in frame), "") for key, aliases in FIELDS.items()}}


def parse_mapping(raw):
    mapping = json.loads(raw)
    if not isinstance(mapping, dict) or any(k not in FIELDS or not isinstance(v, str) for k, v in mapping.items()):
        raise ValueError("请检查目标字段和文件列名。")
    names = [v for v in mapping.values() if v]
    if len(names) != len(set(names)):
        raise ValueError("同一列不能映射到多个目标字段。")
    return mapping


def apply_mapping(frame, mapping):
    # Resolve from the original frame, including swaps. Drop all consumed
    # columns together so that a later selection cannot erase an earlier one.
    removed, selected = set(), {}
    for target, source in mapping.items():
        if source and source not in frame:
            raise ValueError(f"文件缺少列 {source}，请重新选择文件。")
        if target in REQUIRED and not source:
            raise ValueError(f"请为 {target} 选择列。")
        # Keep every ID alias when auto-detected, so conflicting values still fail.
        if target in ("user_id", "video_id") and source in FIELDS[target]:
            continue
        removed.update(FIELDS[target])
        if source:
            removed.add(source)
            selected[target] = frame[source]
    mapped = frame.drop(columns=list(removed), errors="ignore").assign(**selected)
    validate_annotations(mapped)
    return mapped


class Audit:
    def __init__(self, frame):
        self.frame = frame
        self.counts = Counter()
        self.examples = []
        self.csv = io.StringIO(newline="")
        self.writer = csv.writer(self.csv)
        self.writer.writerow(["record", "reason", *[safe_cell(v) for v in frame.columns]])

    def __call__(self, work, valid, quarantine, conflicts):
        reasons = pd.Series("", index=work.index)
        for field in ["user_id", "video_id"]:
            reasons.loc[~work[field].str.len().between(1, 150).fillna(False)] += f"{field} 为空或过长、"
        reasons.loc[~work.watch_time.between(0, 604800).fillna(False)] += "观看秒数越界、"
        reasons.loc[~work.duration.between(0, 86400, inclusive="right").fillna(False)] += "视频时长无效、"
        reasons.loc[~work.event_time.between(0, 4102444800).fillna(False) | work.period.isna()] += "时间无效、"
        reasons.loc[~valid & reasons.eq("")] = "比例或周期无效"
        reasons.loc[valid & quarantine] = "异常标题关联事件"
        if conflicts:
            keys = work[["user_id", "video_id", "event_time"]].itertuples(index=False, name=None)
            reasons.loc[pd.Series([key in conflicts for key in keys], index=work.index) & valid & ~quarantine] = "同一事件的时长或反馈冲突"
        for i, reason in reasons[reasons.ne("")].items():
            reason = reason.rstrip("、")
            self.counts[reason] += 1
            if len(self.examples) < 5:
                self.examples.append({"record": i + 1, "reason": reason})
            self.writer.writerow([i + 1, reason, *(safe_cell(str(v)) for v in self.frame.iloc[i])])


def preview(stream, filename, dataset_id, limit, mapping, policy, checkpoint):
    ids = [mapping[k] for k in ("user_id", "video_id") if mapping.get(k)]
    raw = read_table(stream, filename, limit + 1, ids)
    truncated = len(raw) > limit
    raw = raw.iloc[:limit].reset_index(drop=True)
    frame = apply_mapping(raw, mapping)
    checkpoint("checking")
    audit = Audit(raw)
    clean, quality, capabilities = ingestion.prepare_frame(frame, dataset_id, audit=audit, checkpoint=checkpoint)
    quality.update(mapping=mapping, policy=policy, truncated=truncated, read_limit=limit, excluded_by_reason=dict(audit.counts))
    summary = {key: quality[key] for key in ("raw_rows", "clean_rows", "invalid_rows", "quarantine_rows",
               "duplicates", "replayed_rows", "missing_fields", "deduplication", "validity_rules", "truncated",
               "excluded_by_reason", "row_level_flags")}
    excluded = sum(audit.counts.values())
    if excluded != quality["invalid_rows"] + quality["quarantine_rows"]:
        raise ValueError("异常行数量与清洗结果不符，已停止导入。")
    blocked = ("没有有效记录。" if clean.empty else
               "严格模式下存在异常行，请修复源文件或选择隔离。" if policy == "strict" and excluded else "")
    summary.update(examples=audit.examples, excluded=excluded, blocked=blocked, policy=policy)
    return summary, audit.csv.getvalue().encode("utf-8-sig"), (clean, quality, capabilities)
