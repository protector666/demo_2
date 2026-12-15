"""Stable empty schemas and experiment labels shared across file formats."""
import pandas as pd

from . import event_schema, storage

BEHAVIOR_COLUMNS = ["id", "dataset_id", "user_id", "video_id", "category", "watch_time", "duration",
                    "watch_ratio", "liked", "commented", "shared", "period", "event_time", "title", "tags"]
CONFIG_KEYS = ("dataset_version", "top_k", "seed", "snapshot_sha256", "protocol_fingerprint",
               "train_rows", "valid_rows", "test_rows", "training_positive_pairs", "evaluated_users",
               "candidate_items", "relevance")


def experiment_row(row, active_version):
    config = row["config"]
    metrics = row["metrics"]
    current = (active_version == config.get("dataset_version") and config.get("protocol_fingerprint")
               and config.get("snapshot_sha256"))
    variant = config.get("matched_variant") or config.get("ablation_variant")
    result = {"id": row["id"], "algorithm": row["algorithm"], "created_at": row["created_at"],
              "training_variant": variant or ("raw" if current else "unknown"),
              "scope": "current" if current else "historical", "protocol": row["protocol"],
              **metrics, **{key: config.get(key) for key in CONFIG_KEYS}}
    for metric in ("recall", "ndcg"):
        bounds = (metrics.get("ci95") or {}).get(metric)
        for index, side in enumerate(("lower", "upper")):
            result[f"{metric}_ci95_{side}"] = bounds[index] if bounds else None
    return result


def as_table(rows, kind, dataset):
    if rows:
        return pd.DataFrame(rows)
    if kind == "overview":
        return pd.DataFrame(columns=["key", "label", "value", "unit", "description", "numerator", "denominator"])
    if kind == "experiments":
        empty = dict(id=None, created_at=None, algorithm=None, metrics={"recall": None, "ndcg": None, "ci95": None,
                     "coverage": None}, protocol=None, config={})
        return pd.DataFrame(columns=experiment_row(empty, None).keys())
    columns = BEHAVIOR_COLUMNS.copy()
    # Legacy VK snapshots may have valid row locators without the later
    # official_splits capability. Empty columns do not imply verified splits.
    if dataset["id"] == "vk_lsvd":
        columns.extend(["official_split", "official_week", "source_file", "source_row", "source_context",
                        "opened_comments", "clicked_author"])
    elif dataset["id"] == storage.KUAIRAND_DATASET_ID:
        columns.extend(["source_file", "source_row", "source_context", "exposure_policy"])
    return pd.DataFrame(columns=[*columns, *event_schema.EXTRA_FIELDS])


def time_definition(dataset):
    if dataset["time_granularity"] == "week":
        if not dataset["capabilities"].get("official_splits"):
            return "week only; official week split not verified; event_time NULL"
        return "official week only; source_row is zero-based, event_time NULL"
    if dataset["id"] == storage.KUAIRAND_DATASET_ID:
        return "KuaiRand time_ms / 1000 (Unix seconds); period is UTC+8 date"
    if not dataset["capabilities"].get("precise_time"):
        return "ISO date only; event_time NULL"
    return "exposed_time epoch seconds; p_date ISO date"
