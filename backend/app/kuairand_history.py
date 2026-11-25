"""Descriptive training-history groups for a frozen KuaiRand candidate benchmark."""
import json
from functools import lru_cache
from statistics import mean

import pandas as pd

from . import evaluation, kuairand_benchmark as benchmark, pipeline, robustness_report
from .kuairand_comparison import (ENTRY_TERMS, entry_components, paired_rows, ranking_change, read_rankings,
                                  summarize_entry_components, summarize_ranking_changes)

HISTORY_GROUPS = (
    ("2-9", "2–9 个视频", 2, 9),
    ("10-29", "10–29 个视频", 10, 29),
    ("30+", "30 个及以上", 30, None),
)
METRICS = ("recall", "ndcg")
SNAPSHOT_COLUMNS = ("dataset_id", "user_id", "video_id", "category", "watch_time", "event_time", "source_row_ids")


def training_counts(manifest):
    path = pipeline.snapshot_directory(manifest["dataset_id"], manifest["dataset_version"]) / "data.csv"
    expected = manifest["snapshot_sha256"]
    if pipeline.sha256_file(path) != expected:
        raise ValueError("快手训练快照的校验值与基线证据不符。")
    return read_training_counts(path, expected, manifest["recipe"]["cutoff_ms"], manifest["counts"]["train_rows"])


@lru_cache(maxsize=4)
def read_training_counts(path, expected, cutoff_ms, train_rows):
    frame = pd.read_csv(path, dtype=str, keep_default_na=False, usecols=SNAPSHOT_COLUMNS, nrows=200001)
    frame["source_row_ids"] = frame.source_row_ids.map(json.loads)
    for column in ("watch_time", "event_time"):
        frame[column] = pd.to_numeric(frame[column], errors="coerce")
    observations = benchmark.observations(frame)
    if pipeline.sha256_file(path) != expected:
        raise ValueError("快手训练快照在读取时发生变化。")
    train = observations.loc[observations.policy.eq("standard") & observations.time_ms.lt(cutoff_ms)]
    if len(train) != train_rows:
        raise ValueError("训练记录数与冻结基线不同。")
    return train.groupby("user_id").video_id.nunique().to_dict()


def summarize(manifest, rankings, history):
    video, category = (rankings[name] for name in benchmark.MODEL_LABELS)
    expected = manifest["counts"]
    grouped = {key: [] for key, *_ in HISTORY_GROUPS}
    records = []
    for before, after in paired_rows(manifest, rankings):
        user = before["user_id"]
        count = int(history.get(user, 0))
        if count < 2:
            raise ValueError("评估用户缺少可核对的训练历史。")
        group = next(key for key, _, low, high in HISTORY_GROUPS if count >= low and (high is None or count <= high))
        grouped[group].append((before, after))
        change = ranking_change(before, after)
        records.append({"user_id": user, "history_group": group, "training_videos": count,
            "ranking_change": change, **(entry_components(before, after) if change == "new_entries" else {}),
            "candidates": before["candidate_count"], "targets": len(before["target_ids"]),
            **{f"{name}_{metric}": row[metric] for name, row in (("item_rate", before), ("category_affinity", after)) for metric in METRICS},
            **{f"delta_{metric}": after[metric] - before[metric] for metric in METRICS}})
    if any(sum(row[key] for row in records) != expected[key] for key in ("candidates", "targets")):
        raise ValueError("分组候选或目标数与冻结基线不同。")

    groups = []
    for key, label, _, _ in HISTORY_GROUPS:
        pairs = grouped[key]
        group = {"id": key, "label": label, "users": len(pairs), "candidates": sum(a["candidate_count"] for a, _ in pairs),
            "targets": sum(len(a["target_ids"]) for a, _ in pairs), "metrics": {}}
        if pairs:
            before, after = zip(*pairs)
            paired = evaluation.paired_comparison({**video, "per_user": before}, {**category, "per_user": after},
                                                  manifest["recipe"]["bootstrap_samples"])
            group["metrics"] = {metric: {**paired["metrics"][metric],
                "item_rate": mean(row[metric] for row in before), "category_affinity": mean(row[metric] for row in after)}
                for metric in METRICS}
        groups.append(group)
    return groups, records


def report(version):
    return from_rankings(*read_rankings(version))


def from_rankings(manifest, rankings):
    groups, records = summarize(manifest, rankings, training_counts(manifest))
    source = {"benchmark_version": manifest["version"], "dataset_version": manifest["dataset_version"],
              "snapshot_sha256": manifest["snapshot_sha256"], "protocol_fingerprint": manifest["fingerprint"]}
    recipe = manifest["recipe"]
    components = summarize_entry_components(records, recipe["bootstrap_samples"], recipe["bootstrap_seed"])
    return {"source": source, "users": len(records), "groups": groups,
            "ranking_changes": summarize_ranking_changes(records), "entry_components": components}, records


def export(summary, records):
    source = summary["source"]
    columns = [*source, "user_id", "history_group", "training_videos", "candidates", "targets",
        "item_rate_recall", "category_affinity_recall", "delta_recall",
        "item_rate_ndcg", "category_affinity_ndcg", "delta_ndcg", "ranking_change", *ENTRY_TERMS]
    return robustness_report.csv_bytes(({**source, **row} for row in records), columns)
