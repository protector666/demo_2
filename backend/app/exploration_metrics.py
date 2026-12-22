"""Offline Top-K estimates. Only after ranking may we access targets or categories."""
import math
from collections import Counter

import numpy as np

from . import evaluation


BANDS = ("head", "tail", "fresh")
METRICS = ("ndcg", "recall", "diversity", "mean_exposures", *BANDS)
SAMPLES = 1000


def ratio(value, total):
    return value / total if total else None


def category_diversity(categories):
    """Fraction of unlike pairs among items with a known category."""
    labels = Counter(label for label in categories if label)
    n = sum(labels.values())
    return (1 - sum(c * (c-1) for c in labels.values()) / (n * (n-1))) if n >= 2 else None


def evaluate(users, rankings, targets, bands, counts, categories, seen, k):
    """Compute user means, pooled slot/target shares and union coverage separately."""
    covered = set()
    slots, hits, goals = Counter(), Counter(), Counter()
    values = []
    for user in users:
        row, goal = rankings[user], targets[user]
        if (len(row) != min(k, len(bands) - len(seen.get(user, ())))
                or len(set(row)) != len(row) or any(item not in bands or item in seen.get(user, ()) for item in row)):
            raise ValueError("榜单长度、去重、历史过滤或目录约束不符。")
        local = Counter(bands[v] for v in row)
        covered.update(row)
        slots.update(local)
        goals.update(bands[v] for v in goal)
        hits.update(bands[v] for v in row if v in goal)
        dcg = sum(1 / math.log2(i + 2) for i, v in enumerate(row) if v in goal)
        ideal = sum(1 / math.log2(i + 2) for i in range(min(k, len(goal))))
        diversity = category_diversity(categories.get(v) for v in row)
        values.append([dcg / ideal, len(goal.intersection(row)) / len(goal), diversity,
                       sum(counts[v] for v in row) / len(row), *(local[b] / len(row) for b in BANDS)])
    array = np.asarray(values, dtype=float).reshape(len(users), len(METRICS))
    means = {key: float(np.nanmean(col)) if np.isfinite(col).any() else None
             for key, col in zip(METRICS, array.T)}
    unique = Counter(bands[v] for v in covered)
    catalog = Counter(bands.values())
    details = {b: {"slots": slots[b], "targets": goals[b], "hits": hits[b],
                   "recall": ratio(hits[b], goals[b]), "distinct": unique[b],
                   "coverage": ratio(unique[b], catalog[b]) if users else None} for b in BANDS}
    # Pooled exposure share minus the same group's share of eligible targets.
    # This is a descriptive gap, not an estimate of causal preference.
    gap = slots["head"] / sum(slots.values()) - goals["head"] / sum(goals.values()) if users else None
    return {**means, "head_gap": gap, "users": len(users), "targets": sum(goals.values()), "hits": sum(hits.values()),
            "slots": sum(slots.values()), "diversity_users": int(np.isfinite(array[:, 2]).sum()),
            "coverage": ratio(len(covered), len(bands)) if users else None,
            "distinct": len(covered), "bands": details}, array


def paired(values, baseline, columns=("ndcg", "recall", "tail", "fresh", "diversity")):
    """Aligned users in one window, label budget and seed. No pooling across cells."""
    result = {}
    for key in columns:
        col = METRICS.index(key)
        diff = values[:, col] - baseline[:, col]
        diff = diff[np.isfinite(diff)]
        # A point mass is the exact bootstrap distribution for a constant sample.
        interval = None
        if len(diff) >= 2:
            interval = ([float(diff[0])] * 2 if (diff == diff[0]).all()
                        else evaluation.bootstrap_interval(diff, samples=SAMPLES))
        result[key] = {"users": len(diff), "delta": float(diff.mean()) if len(diff) else None,
                       "ci95": interval}
    return result
