"""Aggregate the fixed-user study. Individual rankings stay in the audit directory."""
from collections import Counter
from importlib.metadata import version
import math
from statistics import median, fmean

import pandas as pd

from app import evaluation
from research.diversity import fit_metadata, list_metrics


def bucket(value):
    if pd.isna(value) or not math.isfinite(value) or value <= 0:
        return "unknown"
    return "short" if value <= 15 else "medium" if value <= 60 else "long"


def slots(items, buckets):
    counts = Counter(buckets[item] for item in items)
    return {name: counts[name] for name in ("short", "medium", "long", "unknown")}


def group_stats(rows, buckets, lists):
    items = [item for row in rows for item in row["ranking"]]
    metrics = ("category_ild", "category_pair_coverage", "author_unique_ratio", "author_known_slot_ratio")
    return dict(users=len(rows), slots=len(items), counts=slots(items, buckets),
                hits=sum(row["hit_count"] > 0 for row in rows),
                targets=sum(row["target_count"] for row in rows),
                **{key: fmean(row[key] for row in rows) if rows else None for key in ("recall", "ndcg")},
                **{key: fmean(lists[row["user_id"]][key] for row in rows) if rows else None for key in metrics})


def summarize(plan, results):
    train = plan.train
    meta = fit_metadata(train, plan.catalog)
    durations = train.drop_duplicates("video_id", keep="last").set_index("video_id").duration
    buckets = {item: bucket(value) for item, value in pd.to_numeric(durations, errors="coerce").items()}
    users = plan.users["test"]
    activity = train.user_id.value_counts().to_dict()
    cut = float(median(activity[user] for user in users))
    pairs = train.loc[evaluation.relevant(train)].drop_duplicates(["user_id", "video_id"])
    report = dict(schema=1, fingerprint=plan.fingerprint, source=plan.protocol["source"],
                  split=plan.protocol["split"], k=plan.protocol["top_k"], catalog=len(plan.catalog),
                  supply=slots(plan.catalog, buckets), median_events=cut, counts=plan.protocol["counts"],
                  training_users=len(activity), positive_pairs=len(pairs),
                  singleton_items=int((pairs.video_id.value_counts() == 1).sum()),
                  packages={k: version(k) for k in ("numpy", "pandas", "lightgbm")},
                  bootstrap_seed=evaluation.BOOTSTRAP_SEED, models={})
    for key, result in results.items():
        test = result["test"]
        rows = test["per_user"]
        lists = {row["user_id"]: list_metrics(row["ranking"], meta) for row in rows}
        groups = {"all": rows, "low": [r for r in rows if activity[r["user_id"]] <= cut],
                  "high": [r for r in rows if activity[r["user_id"]] > cut]}
        baseline = "hybrid" if key == "diverse" or "_q" in key else "popularity"
        diff = evaluation.paired_comparison(results[baseline]["test"], test)
        report["models"][key] = dict(config=result["config"], seed=result["seed"], positives=result["positives"],
            valid=result["valid"]["metrics"], test=test["metrics"], baseline=baseline, paired=diff["metrics"],
            groups={k: group_stats(v, buckets, lists) for k, v in groups.items()})
    return report
