"""Pair runs by training seed and user. A user contributes one observation to the pooled interval."""
from itertools import permutations
from math import fsum, isfinite
from statistics import median, stdev

from app import evaluation
from app.ranking_diagnostics import ACCURACY, MIN_INTERVAL_USERS, paired_delta, require, score


def summarize_differences(rows):
    """Each row holds a single seed's ordered user differences."""
    require(len(rows) >= 2 and rows[0] and all(len(row) == len(rows[0]) for row in rows),
            "需要至少两个完整种子的共同评估用户。")
    means = [fsum(row) / len(row) for row in rows]
    per_user = [fsum(group) / len(rows) for group in zip(*rows, strict=True)]
    summary = paired_delta(per_user)
    low, high = min(means), max(means)
    ci = summary["interval"]
    return dict(**summary, minimum=low, maximum=high, sd=stdev(means),
                positive=sum(m > 0 for m in means), negative=sum(m < 0 for m in means),
                tied=sum(m == 0 for m in means), users=len(per_user),
                all_positive=low > 0, supported=bool(low > 0 and ci and ci[0] > 0))


def compare(users, models, seeds, left, right):
    require(len(seeds) == len(set(seeds)) and len(users) == len(set(users)), "重复种子或用户。")
    paired = []
    differences = {key: [] for key in ACCURACY}
    expected = set(users)
    for seed in seeds:
        a, b = (models.get((name, seed)) for name in (left, right))
        require(a and b and set(a) == set(b) == expected, "缺少同种子实验或配对用户不一致。")
        metrics = {}
        for key in ACCURACY:
            base = [score(a[u], key) for u in users]
            trial = [score(b[u], key) for u in users]
            delta = [y - x for x, y in zip(base, trial, strict=True)]
            differences[key].append(delta)
            metrics[key] = dict(a=fsum(base) / len(users), b=fsum(trial) / len(users), **paired_delta(delta))
        paired.append(dict(seed=seed, metrics=metrics))
    return dict(a=left, b=right, seeds=paired,
                metrics={key: summarize_differences(rows) for key, rows in differences.items()})


def describe(protocol, models, plan, pairs):
    ci = plan["interval"]
    require((ci["minimum_users"], ci["seed"], ci["samples"], ci["level"]) ==
            (MIN_INTERVAL_USERS, evaluation.BOOTSTRAP_SEED, 2000, .95), "配对区间方案已改变。")
    users = protocol.users["test"]
    details = protocol.protocol
    # Every list has already been replayed against this one plan. Never pair across plans.
    return dict(fingerprint=protocol.fingerprint, source=details["source"]["dataset_version"],
                snapshot_sha256=details["source"]["snapshot_sha256"], split=details["split"],
                candidate_sha256=details["candidate_sha256"], targets_sha256=details["target_user_sha256"]["test"],
                candidates=len(protocol.catalog), users=len(users), targets=details["counts"]["test"]["target_events"],
                comparisons=[compare(users, models, plan["seeds"], a, b) for a, b in pairs])


def timing_summary(rounds, plan, digests, users):
    names = plan["models"]
    orders = list(permutations(names))
    require(len(rounds) == plan["timing"]["repeats"] == len(orders) and users > 0, "计时轮次或工作量不符。")
    for order, batch in zip(orders, rounds, strict=True):
        require(tuple(run["model"] for run in batch) == order, "计时轮换顺序不符。")
        for run in batch:
            require(run["ranking_sha256"] == digests[run["model"]], "计时榜单与留出评分不一致。")
            require(all(type(run[k]) is int and run[k] > 0 and isfinite(run[k]) for k in ("fit_ns", "rank_ns")),
                    "耗时无效。")
    summary = {}
    for name in names:
        measured = [r for batch in rounds for r in batch if r["model"] == name]
        stats = {}
        for key in ("fit", "rank"):
            ms = [r[key + "_ns"] / 1e6 for r in measured]
            stats[key] = dict(median_ms=median(ms), min_ms=min(ms), max_ms=max(ms))
        summary[name] = dict(**stats, amortized_ms=stats["rank"]["median_ms"] / users)
    return summary
