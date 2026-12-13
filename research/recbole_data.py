"""Create explicit chronological RecBole benchmark files without ML dependencies."""
from __future__ import annotations

import csv
from collections import Counter, defaultdict
from itertools import groupby
from pathlib import Path
from urllib.parse import quote

if __package__:
    from .common import Event, chronological_split
else:
    from common import Event, chronological_split


def token(value: str) -> str:
    return quote(value, safe="")


def prepare_benchmark(events: list[Event], model: str, directory: Path,
                      dataset: str, max_length: int = 50, target: str = "effective") -> dict:
    parts, protocol = chronological_split(events)

    def positive(event):
        if target == "liked":
            if event.liked is None:
                raise ValueError("liked 目标需要每条记录有 liked")
            return event.liked == 1
        return event.watch_time > 3 or (target == "engaged" and event.liked == 1)

    train, consumed = [], set()
    for event in parts["train"]:
        pair = (event.user_id, event.video_id)
        if positive(event) and pair not in consumed:
            train.append(event)
            consumed.add(pair)
    counts = Counter(event.user_id for event in train)
    users = {user for user, count in counts.items() if count >= 2}
    train = [event for event in train if event.user_id in users]
    catalog = {event.video_id for event in train}
    if len(catalog) < 2:
        raise ValueError("训练正反馈不足：至少需要两个视频及有两次不同视频正反馈的用户")
    histories = defaultdict(list)
    training_rows = []
    for _, group in groupby(train, key=lambda event: event.time):
        group = list(group)
        for event in group:
            history = list(histories[event.user_id][-max_length:])
            if model != "SASRec" or history:
                training_rows.append((event, history))
        for event in group:
            histories[event.user_id].append(event.video_id)
    if not training_rows:
        raise ValueError("同一时间戳内没有可用的严格历史序列，请提供更精确时间字段")
    train_seen = {user: set(items) for user, items in histories.items()}
    if model == "LightGCN" and any(len(items) == len(catalog) for items in train_seen.values()):
        raise ValueError("有训练用户已对全部目录视频产生正反馈，无法负采样；请扩大视频目录或排除该类用户")
    valid_seen = {user: set(items) for user, items in train_seen.items()}
    for event in parts["valid"]:
        if positive(event) and event.user_id in users:
            valid_seen[event.user_id].add(event.video_id)
    selected = {"train": training_rows}
    excluded = {}
    for name, seen in (("valid", train_seen), ("test", valid_seen)):
        chosen, reasons = {}, Counter()
        for event in parts[name]:
            if not positive(event):
                reasons["not_positive"] += 1
            elif event.user_id not in users:
                reasons["cold_user"] += 1
            elif event.video_id not in catalog:
                reasons["cold_item"] += 1
            elif event.video_id in seen[event.user_id]:
                reasons["already_seen_item"] += 1
            elif event.user_id in chosen:
                reasons["additional_positive_for_same_user"] += 1
            else:
                chosen[event.user_id] = (event, histories[event.user_id][-max_length:])
        selected[name] = list(chosen.values())
        excluded[name] = dict(reasons)
        if not selected[name]:
            raise ValueError(f"{name} 没有训练中已知用户和视频的未见正反馈；请扩大样本或使用完整数据")
    directory.mkdir(parents=True, exist_ok=True)
    header = ["user_id:token", "item_id:token", "timestamp:float"]
    if model == "SASRec":
        header.append("item_id_list:token_seq")
    for name, rows in selected.items():
        path = directory / f"{dataset}.{name}.inter"
        with path.open("w", encoding="utf-8", newline="") as stream:
            writer = csv.writer(stream, delimiter="\t")
            writer.writerow(header)
            for event, history in rows:
                values = [token(event.user_id), token(event.video_id), event.time]
                if model == "SASRec":
                    values.append(" ".join(token(item) for item in history))
                writer.writerow(values)
    protocol.update({"positive_label": {"effective": "watch_time > 3 seconds", "liked": "liked", "engaged": "watch_time > 3 seconds OR liked"}[target],
                     "catalog": "videos with training positive feedback from warm users only",
                     "catalog_size": len(catalog), "warm_users": len(users),
                     "train_rows_before_sequence_augmentation": len(train),
                     "benchmark_rows": {name: len(rows) for name, rows in selected.items()},
                     "excluded_holdout": excluded,
                     "heldout_target": "first eligible novel positive per user per global partition",
                     "evaluation_history": "frozen training positive sequence; validation feedback is not appended to SASRec input",
                     "candidate_mask": "padding + train positives for valid; padding + train/valid positives for test",
                     "repeat_policy": "novel-item recommendation; one earliest training positive per user-item",
                     "same_timestamp": "SASRec training sequence includes only strictly earlier timestamps"})
    return {"protocol": protocol, "selected": selected,
            "masks": {"valid": train_seen, "test": valid_seen}, "catalog": catalog}
