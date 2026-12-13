"""Dependency-free canonical CSV validation and chronological feature preparation."""
from __future__ import annotations

import csv
import hashlib
import json
import math
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
from itertools import groupby
from pathlib import Path


@dataclass(frozen=True)
class Event:
    user_id: str
    video_id: str
    time: float
    watch_time: float
    duration: float
    category: str = "unknown"
    liked: int | None = None


def parse_time(value: str) -> float:
    try:
        result = float(value)
    except ValueError:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        result = parsed.timestamp()
    if not math.isfinite(result):
        raise ValueError("时间不能是 NaN 或无穷值")
    return result


def parse_bool(value: str) -> int | None:
    value = value.strip().lower()
    if value in {"", "none", "null"}:
        return None
    if value in {"1", "true", "yes"}:
        return 1
    if value in {"0", "false", "no"}:
        return 0
    raise ValueError(f"无法识别布尔值 {value!r}")


def read_like(row, field):
    if "known_fields" in row:
        try:
            mask = json.loads(row["known_fields"])
        except (TypeError, ValueError) as exc:
            raise ValueError("known_fields 必须是 JSON 对象") from exc
        if not isinstance(mask, dict) or not isinstance(mask.get("liked", False), bool):
            raise ValueError("known_fields.liked 必须是布尔值")
        if not mask.get("liked"):
            return None
    return parse_bool(row[field]) if field else None


def load_events(path: Path) -> tuple[list[Event], dict]:
    fingerprint = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            fingerprint.update(block)
    events, seen = [], {}
    duplicate_count = 0
    metadata_values = defaultdict(set)
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        fields = set(reader.fieldnames or [])
        video_field = next((f for f in ("video_id", "item_id", "pid") if f in fields), None)
        time_field = next((f for f in ("event_time", "timestamp", "exposed_time", "period") if f in fields), None)
        like_field = next((f for f in ("liked", "like", "cvm_like") if f in fields), None)
        if not {"user_id", "watch_time", "duration"} <= fields or not video_field or not time_field:
            raise ValueError("CSV 需要 user_id,video_id,watch_time,duration 和 event_time/timestamp/period")
        for line_number, row in enumerate(reader, start=2):
            try:
                for field in ("dataset_id", "meta_dataset_version"):
                    if field in fields:
                        value = (row.get(field) or "").strip()
                        if not value:
                            raise ValueError(f"{field} 不能缺失；请导出单个数据集版本")
                        metadata_values[field].add(value)
                        if len(metadata_values[field]) > 1:
                            raise ValueError(f"同一训练文件不能混合多个 {field}")
                if "meta_precise_time" in fields and parse_bool(row.get("meta_precise_time") or "") != 1:
                    raise ValueError("该导出未提供经验证的精确时间，禁止使用生成行号训练时间模型")
                user, item = row["user_id"].strip(), row[video_field].strip()
                watch, duration = float(row["watch_time"]), float(row["duration"])
                if not user or not item or not math.isfinite(watch) or not math.isfinite(duration) or watch < 0 or duration <= 0:
                    raise ValueError("用户、视频不能为空，观看时长需非负，视频时长需大于 0")
                event = Event(user, item, parse_time(row[time_field]), watch, duration,
                              row.get("category") or row.get("root_id") or "unknown",
                              read_like(row, like_field))
                key = (user, item, event.time)
                if key in seen:
                    previous = seen[key]
                    if (previous.watch_time, previous.duration, previous.liked) != (event.watch_time, event.duration, event.liked):
                        raise ValueError("同一交互键的反馈冲突，请先完成数据治理")
                    duplicate_count += 1
                    continue
                seen[key] = event
                events.append(event)
            except (ValueError, TypeError, AttributeError) as error:
                raise ValueError(f"CSV 第 {line_number} 行: {error}") from error
    if not events:
        raise ValueError("CSV 没有有效交互")
    events.sort(key=lambda event: (event.time, event.user_id, event.video_id))
    return events, {"input": str(path.resolve()), "sha256": fingerprint.hexdigest(),
                    "unique_interactions": len(events), "duplicate_rows_removed": duplicate_count,
                    "dataset_id": next(iter(metadata_values["dataset_id"]), None),
                    "dataset_version": next(iter(metadata_values["meta_dataset_version"]), None),
                    "time_field": time_field, "timestamp_resolution_warning": time_field == "period"}


def chronological_split(events: list[Event]) -> tuple[dict[str, list[Event]], dict]:
    times = sorted({event.time for event in events})
    if len(times) < 3:
        raise ValueError("严格时间划分至少需要 3 个不同时间点；请导出 event_time")
    first = min(max(1, int(len(times) * .7)), len(times) - 2)
    second = min(max(first + 1, int(len(times) * .85)), len(times) - 1)
    valid_start, test_start = times[first], times[second]
    parts = {"train": [], "valid": [], "test": []}
    for event in events:
        split = "train" if event.time < valid_start else "valid" if event.time < test_start else "test"
        parts[split].append(event)
    protocol = {
        "split": "global chronological 70/15/15 over distinct timestamps; ties never cross splits",
        "valid_start": valid_start, "test_start": test_start,
        "rows": {name: len(rows) for name, rows in parts.items()},
        "time_ranges": {name: [rows[0].time, rows[-1].time] for name, rows in parts.items()},
    }
    return parts, protocol


FEATURES = ["duration", "category_code", "user_past_count", "user_past_effective_rate",
            "user_past_mean_ratio", "user_past_like_rate", "item_past_count",
            "item_past_effective_rate", "item_past_mean_ratio", "item_past_like_rate"]


def build_past_features(parts: dict[str, list[Event]], target: str = "effective") -> tuple[dict, dict]:
    """Training rows see strictly earlier timestamps; validation/test freeze train state."""
    categories = {name: i + 1 for i, name in enumerate(sorted({e.category for e in parts["train"]}))}
    # count, effective count, sum of clipped ratios, like count, known-like count
    users, items = defaultdict(lambda: [0., 0., 0., 0., 0.]), defaultdict(lambda: [0., 0., 0., 0., 0.])

    def summary(stats):
        n, effective, ratio, likes, known_likes = stats
        return [math.log1p(n), effective / n if n else 0., ratio / n if n else 0., likes / known_likes if known_likes else 0.]

    def label(event):
        if target == "liked":
            if event.liked is None:
                raise ValueError("预测 liked 需要每条记录有明确 liked 标签")
            return event.liked
        return int(event.watch_time > 3 or (target == "engaged" and event.liked == 1))

    def update(event):
        for stats in (users[event.user_id], items[event.video_id]):
            stats[0] += 1
            stats[1] += event.watch_time > 3
            stats[2] += min(event.watch_time / event.duration, 1.)
            if event.liked is not None:
                stats[3] += event.liked
                stats[4] += 1

    output = {}
    for name, events in parts.items():
        x, y = [], []
        for _, group in groupby(events, key=lambda event: event.time):
            group = list(group)
            for event in group:
                x.append([event.duration, categories.get(event.category, 0)] + summary(users[event.user_id]) + summary(items[event.video_id]))
                y.append(label(event))
            if name == "train":
                for event in group:
                    update(event)
        output[name] = {"x": x, "y": y}
    return output, {"features": FEATURES, "category_mapping": categories,
                    "history_policy": "train: strictly earlier timestamp; valid/test: frozen training-only aggregates",
                    "label": {"effective": "watch_time > 3 seconds", "liked": "liked", "engaged": "watch_time > 3 seconds OR liked"}[target],
                    "same_timestamp": "all feature rows are computed before any feedback at that timestamp is added"}


def write_json(path: Path, content: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(content, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
